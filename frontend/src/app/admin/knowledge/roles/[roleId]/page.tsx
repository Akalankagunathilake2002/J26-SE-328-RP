import { requireAdmin } from "@/lib/auth";
import type {
  DomainItem,
  KnowledgeSourceItem,
  RoleAliasItem,
  RoleExternalIdItem,
  RoleItem,
} from "@/lib/ssksApi";
import {
  SsksServerHttpError,
  fetchServerSsksDomains,
  fetchServerSsksRoleAliases,
  fetchServerSsksRoleById,
  fetchServerSsksRoleDomains,
  fetchServerSsksRoleExternalIds,
  fetchServerSsksSources,
} from "@/lib/ssksServer";
import { RoleProfileView } from "@/components/admin/knowledge/RoleProfileView";

type Params = Promise<{ roleId: string }>;
type SearchParams = Promise<{ from?: string | string[] }>;

export default async function AdminRoleProfilePage({
  params,
  searchParams,
}: {
  params: Params;
  searchParams?: SearchParams;
}) {
  const { roleId } = await params;
  const decodedId = decodeURIComponent(roleId);
  await requireAdmin(`/admin/knowledge/roles/${encodeURIComponent(decodedId)}`);

  const sp = searchParams ? await searchParams : {};
  const backQuery = typeof sp.from === "string" ? sp.from : "";

  let role: RoleItem | null = null;
  let assignedDomains: DomainItem[] = [];
  let allDomains: DomainItem[] = [];
  let aliases: RoleAliasItem[] = [];
  let externalIds: RoleExternalIdItem[] = [];
  let sources: KnowledgeSourceItem[] = [];
  let initialError: string | null = null;

  try {
    const [rl, doms, allDoms, als, exts, srcs] = await Promise.all([
      fetchServerSsksRoleById(decodedId),
      fetchServerSsksRoleDomains(decodedId),
      fetchServerSsksDomains(),
      fetchServerSsksRoleAliases(decodedId),
      fetchServerSsksRoleExternalIds(decodedId),
      fetchServerSsksSources(),
    ]);
    role = rl;
    assignedDomains = doms;
    allDomains = allDoms;
    aliases = als;
    externalIds = exts;
    sources = srcs;
  } catch (err) {
    if (err instanceof SsksServerHttpError && err.status === 404) {
      initialError = `Canonical role "${decodedId}" does not exist in SSKS.`;
    } else {
      initialError = err instanceof Error ? err.message : "Failed to load canonical role profile.";
    }
  }

  return (
    <RoleProfileView
      roleId={decodedId}
      initialRole={role}
      initialDomains={assignedDomains}
      allDomains={allDomains}
      initialAliases={aliases}
      initialExternalIds={externalIds}
      sources={sources}
      backQuery={backQuery}
      initialError={initialError}
    />
  );
}
