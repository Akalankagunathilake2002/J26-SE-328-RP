import { requireAdmin } from "@/lib/auth";
import type {
  CandidateEntityItem,
  DomainItem,
  KnowledgeSourceItem,
  PaginatedListResult,
} from "@/lib/ssksApi";
import {
  fetchServerSsksCandidateEntitiesPage,
  fetchServerSsksDomains,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import { CandidateEntityReviewView } from "@/components/admin/CandidateEntityReviewView";

export const metadata = {
  title: "Candidate Entity Review — Skillaro Admin",
  description:
    "Review unknown skill and role proposals, inspect submission provenance, and resolve canonical taxonomy concepts.",
};

export default async function AdminCandidateEntitiesPage() {
  await requireAdmin("/admin/candidates/entities");

  let initialPage: PaginatedListResult<CandidateEntityItem> | undefined = undefined;
  let initialError: string | null = null;
  let initialDomains: DomainItem[] = [];
  let initialSources: KnowledgeSourceItem[] = [];

  const [candRes, domRes, srcRes] = await Promise.allSettled([
    fetchServerSsksCandidateEntitiesPage({
      review_status: "PENDING",
      limit: DEFAULT_ADMIN_PAGE_SIZE,
      offset: 0,
    }),
    fetchServerSsksDomains("ACTIVE"),
    fetchServerSsksSources(),
  ]);

  if (candRes.status === "fulfilled") {
    initialPage = candRes.value;
  } else {
    initialError =
      candRes.reason instanceof Error
        ? candRes.reason.message
        : "Failed to load candidate entities from SSKS.";
  }
  if (domRes.status === "fulfilled") initialDomains = domRes.value;
  if (srcRes.status === "fulfilled") initialSources = srcRes.value;

  return (
    <CandidateEntityReviewView
      initialPage={initialPage}
      initialDomains={initialDomains}
      initialSources={initialSources}
      initialError={initialError}
    />
  );
}
