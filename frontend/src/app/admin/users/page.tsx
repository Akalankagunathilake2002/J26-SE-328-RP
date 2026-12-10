import Link from "next/link";

import { CreateUserForm, DeleteUserButton, ResetPasswordButton, RoleSelect } from "@/components/admin/UserActions";
import {
  EmptyState,
  ErrorState,
  PageHeader,
  StatusBadge,
  buttonClasses,
} from "@/components/admin/ui";
import { Avatar } from "@/components/jobs/ui";
import { requireAdmin } from "@/lib/auth";
import { listUsers, ROLES, type Role, type UserList } from "@/lib/adminUsers";
import { dayAgo } from "@/lib/jobs";

export const metadata = {
  title: "Users — Skillaro Admin",
  description: "Manage Skillaro accounts: roles, passwords and access.",
};

const PAGE_SIZE = 25;

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

export default async function AdminUsersPage({ searchParams }: { searchParams: SearchParams }) {
  const admin = await requireAdmin("/admin/users");
  const params = await searchParams;
  const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v)?.trim() || "";
  const q = one(params.q).slice(0, 100);
  const roleParam = one(params.role);
  const role = ROLES.some((r) => r.value === roleParam) ? (roleParam as Role) : undefined;
  const page = Math.max(1, Number.parseInt(one(params.page), 10) || 1);

  let data: UserList | null = null;
  let loadError: string | null = null;
  try {
    data = await listUsers({ q: q || undefined, role, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });
  } catch (error) {
    loadError = error instanceof Error ? error.message : "Users can't be loaded right now.";
  }
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const href = (changes: Record<string, string | number | undefined>) => {
    const next = new URLSearchParams();
    const merged = { q, role, page, ...changes };
    for (const [k, v] of Object.entries(merged)) if (v && !(k === "page" && v === 1)) next.set(k, String(v));
    const s = next.toString();
    return s ? `/admin/users?${s}` : "/admin/users";
  };
  const totalAll = data ? Object.values(data.counts).reduce((a, b) => a + (b ?? 0), 0) : 0;

  return (
    <div className="space-y-6 text-[#1d1b24]">
      <PageHeader
        eyebrow="Platform"
        breadcrumbs={[
          { label: "Control Centre", href: "/admin" },
          { label: "Platform" },
          { label: "Users" },
        ]}
        title={
          <>
            Manage <em className="text-[#5b3df5]">Users</em>
          </>
        }
        description="Every Skillaro account: change roles, reset passwords, add or remove accounts. Role changes apply immediately."
        actions={<CreateUserForm />}
      />

      {data && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="All accounts" value={totalAll} href={href({ role: undefined, page: 1 })} active={!role} />
          {ROLES.map((r) => (
            <Stat key={r.value} label={r.plural} hint={r.hint} value={data.counts[r.value] ?? 0} href={href({ role: r.value, page: 1 })} active={role === r.value} />
          ))}
        </div>
      )}

      {loadError ? (
        <ErrorState title="Unable to load accounts" message={loadError} />
      ) : (
        data && (
          <section className="overflow-hidden rounded-[18px] border border-[#e4dfd5] bg-white shadow-[0_1px_3px_rgba(40,30,10,0.04)]">
            <div className="flex flex-wrap items-center justify-between gap-3 px-[18px] py-4">
              <div className="min-w-0">
                <h2 className="text-[17px] font-extrabold">
                  {role ? ROLES.find((r) => r.value === role)?.plural : "All accounts"}
                  {q && <span className="font-normal text-[#5a5663]"> matching &ldquo;{q}&rdquo;</span>}
                </h2>
                <p className="text-[13px] text-[#5a5663]">
                  {data.total} {data.total === 1 ? "account" : "accounts"}
                </p>
              </div>
              <form action="/admin/users" role="search" className="flex w-full max-w-md items-center gap-2 sm:w-auto">
                {role && <input type="hidden" name="role" value={role} />}
                <input
                  name="q"
                  type="search"
                  defaultValue={q}
                  placeholder="Search by name or email"
                  aria-label="Search users"
                  className="min-h-10 min-w-0 flex-1 rounded-[12px] border border-[#ddd7cb] bg-white px-3.5 text-sm outline-none focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 sm:w-72"
                />
                <button type="submit" className={buttonClasses({ variant: "secondary", size: "md" })}>
                  Search
                </button>
                {(q || role) && (
                  <Link href="/admin/users" className={buttonClasses({ variant: "ghost", size: "sm" })}>
                    Clear
                  </Link>
                )}
              </form>
            </div>
            {data.users.length === 0 ? (
              <div className="border-t border-[#efebe3] p-5">
                <EmptyState
                  compact
                  title="No accounts match"
                  description="Try clearing your search or role filter."
                  className="border-0 bg-transparent shadow-none"
                />
              </div>
            ) : (
              <ul>
                {data.users.map((u) => {
                  const isSelf = u.id === admin.id;
                  return (
                    <li key={u.id} className="flex flex-wrap items-center gap-x-4 gap-y-2.5 border-t border-[#efebe3] px-[18px] py-3.5">
                      <Avatar name={u.full_name} id={u.id} size="sm" />
                      <div className="min-w-0 flex-[1_1_240px]">
                        <p className="flex flex-wrap items-center gap-2 text-sm font-extrabold">
                          {u.full_name}
                          {isSelf && <StatusBadge tone="neutral" label="You" />}
                        </p>
                        <p className="truncate text-[13px] text-[#5a5663]">
                          {u.email} · joined {dayAgo(u.created_at)}
                        </p>
                      </div>
                      <div className="grid grid-cols-[140px_auto_76px] items-start gap-2">
                        <RoleSelect userId={u.id} role={u.role ?? "user"} isSelf={isSelf} name={u.full_name} />
                        <ResetPasswordButton userId={u.id} name={u.full_name} />
                        <DeleteUserButton userId={u.id} name={u.full_name} isSelf={isSelf} />
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
            {pages > 1 && (
              <nav aria-label="Pages" className="flex items-center justify-between gap-3 border-t border-[#efebe3] px-[18px] py-3 text-sm">
                {page > 1 ? (
                  <Link href={href({ page: page - 1 })} className={buttonClasses({ variant: "secondary", size: "sm" })}>
                    ← Previous
                  </Link>
                ) : (
                  <span />
                )}
                <span className="text-[#5a5663]">
                  Page {page} of {pages}
                </span>
                {page < pages ? (
                  <Link href={href({ page: page + 1 })} className={buttonClasses({ variant: "secondary", size: "sm" })}>
                    Next →
                  </Link>
                ) : (
                  <span />
                )}
              </nav>
            )}
          </section>
        )
      )}
    </div>
  );
}

function Stat({ label, value, href, active, hint }: { label: string; value: number; href: string; active: boolean; hint?: string }) {
  return (
    <Link
      href={href}
      title={hint}
      className={`rounded-[18px] border px-[18px] py-3.5 transition ${
        active ? "border-[#c9b8ff] bg-[#f7f5ff]" : "border-[#e4dfd5] bg-white hover:border-[#c9b8ff]"
      }`}
    >
      <p className="text-[13px] font-bold text-[#5a5663]">{label}</p>
      <p className="text-[26px] font-extrabold leading-tight">{value}</p>
    </Link>
  );
}
