import type { Metadata } from "next";
import Link from "next/link";

import { ResetPasswordForm } from "@/components/auth/AuthForms";
import { AuthLayout } from "@/components/auth/AuthLayout";

export const metadata: Metadata = { title: "Choose a new password — Skillaro" };

/** Opened from the reset email: /reset-password?token=… */
export default async function ResetPasswordPage({ searchParams }: PageProps<"/reset-password">) {
  const raw = (await searchParams).token;
  const token = (Array.isArray(raw) ? raw[0] : raw) ?? "";

  return (
    <AuthLayout
      title={
        <>
          Choose a new <em className="text-[#6d4aff]">password</em>
        </>
      }
      subtitle="Pick a password you don't use anywhere else."
      footer={
        <>
          Link expired?{" "}
          <Link href="/forgot-password" className="font-semibold text-brand-blue underline underline-offset-4">
            Get a new one
          </Link>
        </>
      }
    >
      {token ? (
        <ResetPasswordForm token={token} />
      ) : (
        <p className="rounded-xl border border-[#f5c2d6] bg-[#ffeef5] px-4 py-3 text-[15px] font-medium text-[#7a1048]">
          This page needs the link from your reset email. Open the link from the email, or ask for a new one.
        </p>
      )}
    </AuthLayout>
  );
}
