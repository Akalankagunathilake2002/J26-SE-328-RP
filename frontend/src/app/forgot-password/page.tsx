import type { Metadata } from "next";
import Link from "next/link";

import { ForgotPasswordForm } from "@/components/auth/AuthForms";
import { AuthLayout } from "@/components/auth/AuthLayout";

export const metadata: Metadata = { title: "Forgot password — Skillaro" };

export default function ForgotPasswordPage() {
  return (
    <AuthLayout
      title={
        <>
          Forgot your <em className="text-[#6d4aff]">password?</em>
        </>
      }
      subtitle="Enter the email you log in with and we'll send you a link to choose a new one."
      footer={
        <>
          Remembered it?{" "}
          <Link href="/login" className="font-semibold text-brand-blue underline underline-offset-4">
            Log in
          </Link>
        </>
      }
    >
      <ForgotPasswordForm />
    </AuthLayout>
  );
}
