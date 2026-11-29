import type { Metadata } from "next";

import { Navbar } from "@/components/home/Navbar";
import { Footer } from "@/components/home/Footer";
import { requireUser } from "@/lib/auth";
import MockInterviewClient from "@/components/mock-interview/MockInterviewClient";
import { myInvitations, type Invitation } from "@/lib/invitations";

export const metadata: Metadata = {
  title: "Mock Interview & AI Learning Assistant — Skillaro",
  description:
    "Practice face-to-face AI mock technical interviews with Elena Vance and receive personalized learning guidance grounded in RAG.",
};

export default async function MockInterviewPage({ searchParams }: PageProps<"/mock-interview">) {
  const raw = (await searchParams).invitation;
  const invitationId = (Array.isArray(raw) ? raw[0] : raw) ?? "";
  const user = await requireUser(invitationId ? `/mock-interview?invitation=${encodeURIComponent(invitationId)}` : "/mock-interview");
  // Interviews companies scheduled for this student (none for other accounts, or if the service is down)
  let invitations: Invitation[] = [];
  try {
    invitations = await myInvitations();
  } catch {
    invitations = [];
  }

  return (
    <div className="flex min-h-screen flex-col bg-page">
      <Navbar currentPath="/mock-interview" />
      <main className="flex-1 px-4 py-8 sm:px-6 lg:px-8">
        <MockInterviewClient user={user} invitations={invitations} highlightInvitation={invitationId} />
      </main>
      <Footer />
    </div>
  );
}

