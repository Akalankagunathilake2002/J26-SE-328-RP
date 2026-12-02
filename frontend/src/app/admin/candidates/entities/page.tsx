import Link from "next/link";
import { ArrowLeft, ShieldCheck } from "lucide-react";

import { requireAdmin } from "@/lib/auth";
import type { CandidateEntityItem, DomainItem, KnowledgeSourceItem } from "@/lib/ssksApi";
import {
  fetchServerSsksCandidateEntities,
  fetchServerSsksDomains,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { CandidateEntityReviewView } from "@/components/admin/CandidateEntityReviewView";

export const metadata = {
  title: "Candidate Entity Review — Skillaro Admin",
  description:
    "Review unknown skill and role proposals, inspect submission provenance, and resolve canonical taxonomy concepts.",
};

export default async function AdminCandidateEntitiesPage() {
  await requireAdmin("/admin/candidates/entities");

  let initialCandidates: CandidateEntityItem[] | undefined = undefined;
  let initialError: string | null = null;
  let initialDomains: DomainItem[] = [];
  let initialSources: KnowledgeSourceItem[] = [];

  const [candRes, domRes, srcRes] = await Promise.allSettled([
    fetchServerSsksCandidateEntities({ review_status: "PENDING", limit: 25, offset: 0 }),
    fetchServerSsksDomains("ACTIVE"),
    fetchServerSsksSources(),
  ]);

  if (candRes.status === "fulfilled") {
    initialCandidates = candRes.value;
  } else {
    initialError =
      candRes.reason instanceof Error
        ? candRes.reason.message
        : "Failed to load candidate entities from SSKS.";
  }
  if (domRes.status === "fulfilled") initialDomains = domRes.value;
  if (srcRes.status === "fulfilled") initialSources = srcRes.value;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex items-center gap-1.5 rounded-full border border-ink bg-[#ffde4d] px-2.5 py-0.5 text-xs font-black uppercase tracking-wider text-ink">
          <ShieldCheck className="size-3.5" />
          SSKS Taxonomy Governance
        </div>
        <Link
          href="/admin/candidates"
          className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-white px-3 py-1.5 text-xs font-bold text-ink hover:bg-[#fff9f2]"
        >
          <ArrowLeft className="size-3.5" />
          All Candidate Reviews
        </Link>
      </div>

      <CandidateEntityReviewView
        initialCandidates={initialCandidates}
        initialDomains={initialDomains}
        initialSources={initialSources}
        initialError={initialError}
      />
    </div>
  );
}
