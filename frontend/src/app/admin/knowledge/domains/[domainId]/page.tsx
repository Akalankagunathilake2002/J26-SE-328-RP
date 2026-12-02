import { requireAdmin } from "@/lib/auth";
import type { DomainItem, RoleItem, SkillItem } from "@/lib/ssksApi";
import {
  SsksServerHttpError,
  fetchServerSsksDomainById,
  fetchServerSsksRolesAll,
  fetchServerSsksSkillsAll,
} from "@/lib/ssksServer";
import { DomainProfileView } from "@/components/admin/knowledge/DomainProfileView";

type Params = Promise<{ domainId: string }>;
type SearchParams = Promise<{ from?: string | string[] }>;

export default async function AdminDomainProfilePage({
  params,
  searchParams,
}: {
  params: Params;
  searchParams?: SearchParams;
}) {
  const { domainId } = await params;
  const decodedId = decodeURIComponent(domainId);
  await requireAdmin(`/admin/knowledge/domains/${encodeURIComponent(decodedId)}`);

  const sp = searchParams ? await searchParams : {};
  const backQuery = typeof sp.from === "string" ? sp.from : "";

  let domain: DomainItem | null = null;
  let skills: SkillItem[] = [];
  let roles: RoleItem[] = [];
  let initialError: string | null = null;

  try {
    const [d, domainSkills, domainRoles] = await Promise.all([
      fetchServerSsksDomainById(decodedId),
      fetchServerSsksSkillsAll({ domain_id: decodedId }),
      fetchServerSsksRolesAll({ domain_id: decodedId }),
    ]);
    domain = d;
    skills = domainSkills;
    roles = domainRoles;
  } catch (err) {
    if (err instanceof SsksServerHttpError && err.status === 404) {
      initialError = `Domain "${decodedId}" does not exist in SSKS.`;
    } else {
      initialError = err instanceof Error ? err.message : "Failed to load domain profile.";
    }
  }

  return (
    <DomainProfileView
      domainId={decodedId}
      initialDomain={domain}
      initialSkills={skills}
      initialRoles={roles}
      backQuery={backQuery}
      initialError={initialError}
    />
  );
}
