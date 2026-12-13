"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  Briefcase,
  GitBranch,
  GitPullRequest,
  Globe2,
  Layers,
  RotateCcw,
} from "lucide-react";

import {
  SsksApiError,
  fetchSsksCandidateEntitiesPage,
  fetchSsksCandidateRelationshipsPage,
  fetchSsksDomains,
  fetchSsksEmbeddingSummary,
  fetchSsksRelationshipsAll,
  fetchSsksRolesAll,
  fetchSsksSkillsAll,
  type SkillEmbeddingLifecycleSummary,
} from "@/lib/ssksApi";
import { EmbeddingManagementSection } from "@/components/admin/knowledge/EmbeddingManagementSection";
import {
  Button,
  PageHeader,
  SectionHeader,
  StatusBadge,
  buttonClasses,
} from "@/components/admin/ui";

export interface KnowledgeMetricValue {
  count: number | null;
  capped?: boolean;
  secondaryLabel?: string | null;
  error?: string | null;
}

export interface SharedKnowledgeMetrics {
  domains: KnowledgeMetricValue;
  roles: KnowledgeMetricValue;
  skills: KnowledgeMetricValue;
  relationships: KnowledgeMetricValue;
  pendingCandidateEntities: KnowledgeMetricValue;
  pendingCandidateRelationships: KnowledgeMetricValue;
}

export interface SharedKnowledgeViewProps {
  initialMetrics: SharedKnowledgeMetrics;
  initialEmbeddingSummary?: SkillEmbeddingLifecycleSummary | null;
  initialEmbeddingError?: string | null;
}

function formatMetricError(err: unknown, fallback: string): string {
  if (err instanceof SsksApiError) {
    if (err.status === 401 || err.status === 403) {
      return `Authorization error (${err.status}): ${err.detail || err.message}`;
    }
    return err.detail || err.message || fallback;
  }
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}

function formatMetricNumber(metric: KnowledgeMetricValue): string {
  if (metric.count === null) return "Unavailable";
  return `${metric.count.toLocaleString()}${metric.capped ? "+" : ""}`;
}

export function SharedKnowledgeView({
  initialMetrics,
  initialEmbeddingSummary = null,
  initialEmbeddingError = null,
}: SharedKnowledgeViewProps) {
  const [metrics, setMetrics] = useState<SharedKnowledgeMetrics>(initialMetrics);
  const [embeddingSummary, setEmbeddingSummary] =
    useState<SkillEmbeddingLifecycleSummary | null>(initialEmbeddingSummary);
  const [embeddingError, setEmbeddingError] = useState<string | null>(initialEmbeddingError);
  const [isRefreshing, setIsRefreshing] = useState(false);

  const refreshEmbeddingSummary = async () => {
    try {
      const nextSum = await fetchSsksEmbeddingSummary();
      setEmbeddingSummary(nextSum);
      setEmbeddingError(null);
    } catch (err) {
      setEmbeddingError(
        formatMetricError(err, "Failed to load embedding lifecycle summary."),
      );
    }
  };

  const handleRefresh = async () => {
    if (isRefreshing) return;
    setIsRefreshing(true);

    const [domainsRes, rolesRes, skillsRes, relsRes, candEntRes, candRelRes, embRes] =
      await Promise.allSettled([
        fetchSsksDomains(),
        fetchSsksRolesAll(),
        fetchSsksSkillsAll(),
        fetchSsksRelationshipsAll(),
        fetchSsksCandidateEntitiesPage({ review_status: "PENDING", limit: 100, offset: 0 }),
        fetchSsksCandidateRelationshipsPage({ review_status: "PENDING", limit: 100, offset: 0 }),
        fetchSsksEmbeddingSummary(),
      ]);

    const next: SharedKnowledgeMetrics = {
      domains:
        domainsRes.status === "fulfilled"
          ? {
              count: domainsRes.value.length,
              secondaryLabel: `${domainsRes.value.filter((d) => d.status === "ACTIVE").length} active domain(s)`,
            }
          : { count: null, error: formatMetricError(domainsRes.reason, "Failed to load domains.") },
      roles:
        rolesRes.status === "fulfilled"
          ? {
              count: rolesRes.value.length,
              secondaryLabel: `${rolesRes.value.filter((r) => r.status === "ACTIVE").length} active role(s)`,
            }
          : { count: null, error: formatMetricError(rolesRes.reason, "Failed to load canonical roles.") },
      skills:
        skillsRes.status === "fulfilled"
          ? {
              count: skillsRes.value.length,
              secondaryLabel: `${skillsRes.value.filter((s) => s.status === "ACTIVE").length} active skill(s)`,
            }
          : { count: null, error: formatMetricError(skillsRes.reason, "Failed to load canonical skills.") },
      relationships:
        relsRes.status === "fulfilled"
          ? {
              count: relsRes.value.filter((r) => r.verification_status === "VERIFIED").length,
              secondaryLabel: `${relsRes.value.length} total recorded link(s)`,
            }
          : {
              count: null,
              error: formatMetricError(relsRes.reason, "Failed to load skill relationships."),
            },
      pendingCandidateEntities:
        candEntRes.status === "fulfilled"
          ? {
              count:
                candEntRes.value.totalCount !== null
                  ? candEntRes.value.totalCount
                  : candEntRes.value.items.length,
              capped: candEntRes.value.totalCount === null && candEntRes.value.hasNextPage,
              secondaryLabel: "Awaiting admin entity triage",
            }
          : {
              count: null,
              error: formatMetricError(
                candEntRes.reason,
                "Failed to load pending candidate entities.",
              ),
            },
      pendingCandidateRelationships:
        candRelRes.status === "fulfilled"
          ? {
              count:
                candRelRes.value.totalCount !== null
                  ? candRelRes.value.totalCount
                  : candRelRes.value.items.length,
              capped: candRelRes.value.totalCount === null && candRelRes.value.hasNextPage,
              secondaryLabel: "Awaiting ontology verification",
            }
          : {
              count: null,
              error: formatMetricError(
                candRelRes.reason,
                "Failed to load pending candidate relationships.",
              ),
            },
    };

    setMetrics(next);
    if (embRes.status === "fulfilled") {
      setEmbeddingSummary(embRes.value);
      setEmbeddingError(null);
    } else {
      setEmbeddingError(
        formatMetricError(embRes.reason, "Failed to load embedding lifecycle summary."),
      );
    }
    setIsRefreshing(false);
  };

  const statCards: Array<{
    key: string;
    label: string;
    metric: KnowledgeMetricValue;
    icon: typeof Globe2;
    href?: string;
    accent?: boolean;
  }> = [
    {
      key: "domains",
      label: "Domains",
      metric: metrics.domains,
      icon: Globe2,
      href: "/admin/knowledge/domains",
    },
    {
      key: "roles",
      label: "Canonical Roles",
      metric: metrics.roles,
      icon: Briefcase,
      href: "/admin/knowledge/roles",
    },
    {
      key: "skills",
      label: "Canonical Skills",
      metric: metrics.skills,
      icon: Layers,
      href: "/admin/knowledge/skills",
    },
    {
      key: "relationships",
      label: "Verified Relationships",
      metric: metrics.relationships,
      icon: GitBranch,
      href: "/admin/knowledge/relationships",
    },
    {
      key: "candidate-entities",
      label: "Pending Candidate Entities",
      metric: metrics.pendingCandidateEntities,
      icon: GitPullRequest,
      href: "/admin/candidates/entities",
      accent: (metrics.pendingCandidateEntities.count ?? 0) > 0,
    },
    {
      key: "candidate-relationships",
      label: "Pending Candidate Relationships",
      metric: metrics.pendingCandidateRelationships,
      icon: GitPullRequest,
      href: "/admin/candidates",
      accent: (metrics.pendingCandidateRelationships.count ?? 0) > 0,
    },
  ];

  const managementSections = [
    {
      key: "domains",
      title: "Domains",
      description:
        "Manage industry domains, inspect lifecycle status, and govern canonical taxonomy boundaries for skills and roles.",
      href: "/admin/knowledge/domains",
      actionLabel: "Manage Domains",
      metric: metrics.domains,
      countNoun: "domain(s)",
      icon: Globe2,
    },
    {
      key: "skills",
      title: "Skills",
      description:
        "Browse the canonical SK-* catalogue, inspect aliases, external IDs, and domain links, and update or safely retire skills.",
      href: "/admin/knowledge/skills",
      actionLabel: "Manage Skills",
      metric: metrics.skills,
      countNoun: "skill(s)",
      icon: Layers,
    },
    {
      key: "roles",
      title: "Roles",
      description:
        "Browse canonical RL-* career roles, inspect aliases and external taxonomy IDs, and govern single-domain role assignments.",
      href: "/admin/knowledge/roles",
      actionLabel: "Manage Roles",
      metric: metrics.roles,
      countNoun: "role(s)",
      icon: Briefcase,
    },
    {
      key: "relationships",
      title: "Relationships",
      description:
        "Curate verified directional ontology links across canonical skills (EQUIVALENT_TO, BROADER_THAN, PART_OF, PREREQUISITE_OF).",
      href: "/admin/knowledge/relationships",
      actionLabel: "Manage Relationships",
      metric: metrics.relationships,
      countNoun: "verified link(s)",
      icon: GitBranch,
    },
  ];

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Shared Knowledge"
        title={
          <>
            Shared <em className="text-[#5b3df5]">Knowledge</em>
          </>
        }
        description="Central taxonomy and semantic knowledge management workspace governing Skillaro's domains, canonical skills, career roles, and verified graph relationships."
        breadcrumbs={[
          { label: "Control Centre", href: "/admin" },
          { label: "Shared Knowledge" },
        ]}
        actions={
          <Button
            type="button"
            variant="secondary"
            size="md"
            disabled={isRefreshing}
            onClick={() => void handleRefresh()}
            leftIcon={
              <RotateCcw
                className={`size-4 ${isRefreshing ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
            }
          >
            Refresh Counts
          </Button>
        }
      />

      {/* Live SSKS Overview Statistics */}
      <section aria-label="Shared Knowledge statistics" className="space-y-3">
        <SectionHeader
          title="Knowledge Base Overview"
          description="Live record counts retrieved directly from the Shared Skill Knowledge Service."
        />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {statCards.map((card) => {
            const Icon = card.icon;
            const isUnavailable = Boolean(card.metric.error) || card.metric.count === null;
            return (
              <div
                key={card.key}
                className="flex flex-col justify-between rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)]"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[#6b6979]">{card.label}</span>
                    <div className="grid size-8 place-items-center rounded-xl border border-[#e4dfd5] bg-[#faf8f5] text-[#5b3df5]">
                      <Icon className="size-4" aria-hidden="true" />
                    </div>
                  </div>

                  <div className="mt-3 flex items-baseline gap-2.5">
                    {isUnavailable ? (
                      <StatusBadge tone="danger" label="Unavailable" dot />
                    ) : (
                      <p
                        className={`font-editorial text-3xl font-semibold tabular-nums ${
                          card.accent ? "text-[#5b3df5]" : "text-[#141413]"
                        }`}
                      >
                        {formatMetricNumber(card.metric)}
                      </p>
                    )}
                  </div>
                </div>

                <div className="mt-3 border-t border-[#efebe3] pt-3">
                  {card.metric.error ? (
                    <p className="flex items-start gap-1.5 text-xs text-[#9c2b2e]">
                      <AlertCircle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                      <span className="line-clamp-2">{card.metric.error}</span>
                    </p>
                  ) : (
                    <div className="flex items-center justify-between gap-2 text-xs text-[#6b6979]">
                      <span>{card.metric.secondaryLabel ?? "Live SSKS count"}</span>
                      {card.href && (
                        <Link
                          href={card.href}
                          className="inline-flex items-center gap-1 font-semibold text-[#5b3df5] hover:text-[#4527d4]"
                        >
                          Open
                          <ArrowRight className="size-3" aria-hidden="true" />
                        </Link>
                      )}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Integrated Skill Embeddings Lifecycle & Manual Generation */}
      <EmbeddingManagementSection
        summary={embeddingSummary}
        error={embeddingError}
        onRefreshSummary={refreshEmbeddingSummary}
      />

      {/* Management Workspaces */}
      <section aria-label="Knowledge management workspaces" className="space-y-3">
        <SectionHeader
          title="Knowledge Management Modules"
          description="Open dedicated administrative tools for canonical taxonomy governance."
        />
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {managementSections.map((section) => {
            const Icon = section.icon;
            const hasCount = section.metric.count !== null && !section.metric.error;
            return (
              <div
                key={section.key}
                className="flex flex-col justify-between rounded-[18px] border border-[#e4dfd5] bg-white p-5 shadow-[0_1px_3px_rgba(40,30,10,0.04)] transition-colors hover:border-[#d3c8f8]"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <div className="grid size-10 shrink-0 place-items-center rounded-[12px] border border-[#dcd3fb] bg-[#f4f1ff] text-[#5b3df5]">
                        <Icon className="size-5" aria-hidden="true" />
                      </div>
                      <div>
                        <h3 className="font-editorial text-lg font-semibold text-[#141413]">
                          {section.title}
                        </h3>
                        <p className="text-xs text-[#6b6979]">
                          {hasCount
                            ? `${section.metric.count?.toLocaleString()} ${section.countNoun}`
                            : "Count unavailable"}
                        </p>
                      </div>
                    </div>

                    {section.metric.error ? (
                      <StatusBadge tone="danger" label="Unavailable" dot />
                    ) : (
                      <StatusBadge tone="violet" label="SSKS Canonical" />
                    )}
                  </div>

                  <p className="text-sm leading-relaxed text-[#4a4752]">{section.description}</p>
                </div>

                <div className="mt-5 flex items-center justify-between gap-3 border-t border-[#efebe3] pt-4">
                  <span className="text-xs text-[#6b6979]">
                    {section.metric.error
                      ? "Check backend connectivity before editing"
                      : section.metric.secondaryLabel ?? "Server-side paginated management"}
                  </span>
                  <Link
                    href={section.href}
                    className={buttonClasses({ variant: "secondary", size: "sm" })}
                  >
                    <span>{section.actionLabel}</span>
                    <ArrowRight className="size-3.5" aria-hidden="true" />
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Governance Context */}
      <section className="rounded-[18px] border border-[#e4dfd5] bg-[#faf8f5] p-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="grid size-9 shrink-0 place-items-center rounded-xl border border-[#e4dfd5] bg-white text-[#5b3df5]">
              <BookOpen className="size-4" aria-hidden="true" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[#141413]">
                Candidate Review &amp; Promotion Boundary
              </h3>
              <p className="mt-0.5 text-xs leading-relaxed text-[#5a5663]">
                Incoming terms and relationships proposed by C01, C02, or C03 enter the Candidate
                Reviews queues first and only appear in canonical SSKS catalogues after admin
                approval.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Link
              href="/admin/candidates/entities"
              className={buttonClasses({ variant: "primary", size: "sm" })}
            >
              <span>Candidate Entities</span>
              <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
            <Link
              href="/admin/candidates"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <span>Candidate Relationships</span>
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
