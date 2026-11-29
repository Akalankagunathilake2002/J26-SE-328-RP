import type { Metadata } from "next";
import Link from "next/link";

import { PasswordForm, ProfileForm } from "@/components/account/AccountForms";
import { Footer } from "@/components/home/Footer";
import { Navbar } from "@/components/home/Navbar";
import { requireUser } from "@/lib/auth";

export const metadata: Metadata = {
  title: "Account settings — Skillaro",
  description: "Edit your name and email, and change your password.",
};

const ROLE_LABEL: Record<string, string> = { user: "Student", hr: "Company", admin: "Admin" };

/** Account settings for every logged-in user: students, company accounts and admins. */
export default async function AccountPage() {
  const user = await requireUser("/account");
  const role = ROLE_LABEL[user.role ?? "user"] ?? user.role;
  const joined = new Date(user.created_at).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

  return (
    <div className="flex min-h-screen flex-col bg-page text-ink">
      <Navbar currentPath="/account" />
      <main className="mx-auto w-full max-w-[760px] flex-1 px-4 py-8 sm:px-6 sm:py-10">
        <div className="mb-6">
          <h1 className="font-display text-[34px] leading-tight font-semibold">
            Account <em className="text-[#5b3df5]">settings</em>
          </h1>
          <p className="mt-1 text-[15px] text-[#5a5663]">
            {role} account · joined {joined}
            {user.role === "admin" && (
              <>
                {" · "}
                <Link href="/admin" className="font-bold text-[#4a2fd0] underline-offset-2 hover:underline">
                  Admin portal
                </Link>
              </>
            )}
          </p>
        </div>

        <div className="flex flex-col gap-5">
          <section aria-labelledby="profile-heading" className="rounded-[20px] border border-[#e4dfd5] bg-white p-6 sm:p-7">
            <h2 id="profile-heading" className="text-xl font-extrabold">
              Profile
            </h2>
            <p className="mt-1 mb-5 text-[14px] text-[#5a5663]">Your name appears on your interviews, applications and reports.</p>
            <ProfileForm fullName={user.full_name} email={user.email} />
          </section>

          <section aria-labelledby="password-heading" className="rounded-[20px] border border-[#e4dfd5] bg-white p-6 sm:p-7">
            <h2 id="password-heading" className="text-xl font-extrabold">
              Password
            </h2>
            <p className="mt-1 mb-5 text-[14px] text-[#5a5663]">Enter your current password, then the new one twice.</p>
            <PasswordForm />
          </section>

          <p className="text-[13px] text-[#5a5663]">
            Your role ({role}) can only be changed by a Skillaro admin.
          </p>
        </div>
      </main>
      <Footer />
    </div>
  );
}
