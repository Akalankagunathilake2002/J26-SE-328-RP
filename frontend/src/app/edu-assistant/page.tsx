import type { Metadata } from "next";

import { Navbar } from "@/components/home/Navbar";
import { Footer } from "@/components/home/Footer";
import { requireUser } from "@/lib/auth";
import EduAssistantClient from "@/components/mock-interview/EduAssistantClient";
import { getPlan, type ImprovementPlan } from "@/lib/improvementPlans";

export const metadata: Metadata = {
  title: "Skillaro Edu Assistant — Skillaro",
  description: "Chat with Skillaro about your curriculum, or learn a topic step by step with quizzes built on Bloom's taxonomy.",
};

export default async function EduAssistantPage({
  searchParams,
}: {
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}) {
  const params = await searchParams;
  const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v)?.trim().slice(0, 100) || undefined;
  const planId = one(params.plan);
  const user = await requireUser(planId ? `/edu-assistant?plan=${encodeURIComponent(planId)}` : "/edu-assistant");
  // An improvement plan from a readiness analysis (C03): its skill gaps are loaded, nothing to pick again
  let plan: ImprovementPlan | null = null;
  let planError: string | null = null;
  if (planId) {
    try {
      plan = await getPlan(planId);
    } catch (e) {
      planError = e instanceof Error ? e.message : "Your improvement plan couldn't be loaded.";
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-page">
      <Navbar currentPath="/edu-assistant" />
      <main className="flex-1 px-4 py-8 sm:px-6 lg:px-8">
        <EduAssistantClient
          studentId={user.id}
          studentName={user.full_name || user.email}
          initialLearn={one(params.learn)}
          initialRole={plan?.target_role ?? one(params.role)}
          plan={plan}
          planError={planError}
        />
      </main>
      <Footer />
    </div>
  );
}
