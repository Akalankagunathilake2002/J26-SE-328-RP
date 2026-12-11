import { requireAdmin } from "@/lib/auth";
import {
  fetchServerSsksEmbeddingStatusesPage,
  fetchServerSsksEmbeddingSummary,
} from "@/lib/ssksServer";
import { DEFAULT_ADMIN_PAGE_SIZE } from "@/components/admin/ui";
import { EmbeddingsManagementView } from "@/components/admin/knowledge";

export const metadata = {
  title: "Embeddings — Shared Knowledge — Skillaro Admin",
  description:
    "Monitor canonical skill embedding generation, stale invalidation, retries, and manual regeneration.",
};

export default async function AdminKnowledgeEmbeddingsPage() {
  await requireAdmin("/admin/knowledge/embeddings");

  let initialSummary = null;
  let initialPage = undefined;
  let initialError: string | null = null;

  const [sumRes, pageRes] = await Promise.allSettled([
    fetchServerSsksEmbeddingSummary(),
    fetchServerSsksEmbeddingStatusesPage({
      limit: DEFAULT_ADMIN_PAGE_SIZE,
      offset: 0,
    }),
  ]);

  if (sumRes.status === "fulfilled") {
    initialSummary = sumRes.value;
  } else {
    initialError =
      sumRes.reason instanceof Error
        ? sumRes.reason.message
        : "Failed to load SSKS embedding lifecycle summary.";
  }

  if (pageRes.status === "fulfilled") {
    initialPage = pageRes.value;
  } else if (!initialError) {
    initialError =
      pageRes.reason instanceof Error
        ? pageRes.reason.message
        : "Failed to load SSKS embedding status records.";
  }

  return (
    <EmbeddingsManagementView
      initialSummary={initialSummary}
      initialPage={initialPage}
      initialError={initialError}
    />
  );
}
