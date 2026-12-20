"use server";

import { AuthServiceError } from "@/lib/auth";
import { planForAnalysis, startPlan } from "@/lib/improvementPlans";

// For C03's result modal ("Start Improvement Plan"):
//
//   const res = await startImprovementPlan(analysisId, selectedSkillIds);
//   if (res.planId) router.push(`/edu-assistant?plan=${res.planId}`); else show(res.error);
//
// Calling it again for the same analysis resumes the student's plan (with the new selection).

export type StartPlanResult = { planId?: string; resumed?: boolean; error?: string };

const message = (e: unknown) => (e instanceof AuthServiceError ? e.message : "Something went wrong. Please try again.");

export async function startImprovementPlan(analysisId: string, selectedSkillIds: string[] = []): Promise<StartPlanResult> {
  if (!/^[0-9a-f-]{36}$/i.test(analysisId)) return { error: "That readiness analysis wasn't found." };
  try {
    const plan = await startPlan(analysisId, selectedSkillIds.filter((s) => typeof s === "string").slice(0, 20));
    return { planId: plan.plan_id, resumed: plan.resumed };
  } catch (e) {
    return { error: message(e) };
  }
}

/** The student's plan for an analysis, if they started one (for a "Continue plan" label) */
export async function improvementPlanFor(analysisId: string): Promise<{ planId: string; skillsCompleted: number; skills: number } | null> {
  if (!/^[0-9a-f-]{36}$/i.test(analysisId)) return null;
  try {
    const plan = await planForAnalysis(analysisId);
    return plan ? { planId: plan.plan_id, skillsCompleted: plan.skills_completed, skills: plan.skills.length } : null;
  } catch {
    return null;
  }
}
