"use client";

import { CheckCircle2, Target } from "lucide-react";

import type { EduMastery, LessonLevel } from "@/lib/ragApi";
import type { ImprovementPlan } from "@/lib/improvementPlans";
import { LEVELS, levelLabel } from "./SkillaroLesson";

const PASS = 60; // best quiz score that counts a stage as passed (learning service MASTERY_PERCENT)

/**
 * The skill gaps from the student's readiness analysis (C03), in its priority order. Each is learned with the
 * normal Edu Assistant lessons and quizzes; progress comes from the same quiz results, so it updates as they go.
 */
export default function ImprovementPlanPanel({
  plan,
  mastery,
  busy,
  activeTopic,
  onTeach,
}: {
  plan: ImprovementPlan;
  mastery: EduMastery | null;
  busy: boolean;
  activeTopic: string | null;
  onTeach: (skill: string, level: LessonLevel) => void;
}) {
  // Live results this session (after each quiz) take over from those the plan was loaded with
  const best = (skill: string, level: LessonLevel): number | null => {
    const live = mastery?.entries.find((e) => e.topic.trim().toLowerCase() === skill.trim().toLowerCase() && e.level === level);
    const loaded = plan.skills.find((s) => s.skillName === skill)?.stages[level]?.best_percent ?? null;
    return live ? Math.max(live.best_percent, loaded ?? 0) : loaded;
  };
  const skills = plan.skills.map((s) => {
    const stages = LEVELS.map((l) => ({ ...l, percent: best(s.skillName, l.level) }));
    const next = stages.find((st) => (st.percent ?? 0) < PASS);
    return { ...s, stages, next: next?.level ?? null };
  });
  const done = skills.filter((s) => !s.next).length;
  const score = plan.readiness_score == null ? null : Math.round(plan.readiness_score <= 1 ? plan.readiness_score * 100 : plan.readiness_score);

  return (
    <section aria-label="Your improvement plan" className="space-y-3 border-2 border-ink bg-white p-4 shadow-[4px_4px_0_var(--color-ink)]">
      <div>
        <h3 className="flex items-center gap-2 font-condensed text-base font-bold uppercase tracking-wider text-ink">
          <Target className="size-4" /> Your improvement plan
        </h3>
        <p className="mt-1 text-xs text-muted">
          {plan.target_role}
          {plan.career_level ? ` · ${plan.career_level}` : ""}
          {score != null ? ` · readiness ${score}%` : ""} · {done} of {skills.length} skills done
        </p>
        <div className="mt-2 h-2 w-full border border-ink bg-cream" aria-hidden="true">
          <div className="h-full bg-lime transition-all" style={{ width: `${skills.length ? (done / skills.length) * 100 : 0}%` }} />
        </div>
      </div>
      <ol className="space-y-2.5">
        {skills.map((s, i) => (
          <li
            key={s.skillId}
            className={`space-y-1.5 border-2 p-2.5 ${activeTopic?.toLowerCase() === s.skillName.toLowerCase() ? "border-ink bg-butter/40" : "border-ink/30 bg-cream"}`}
          >
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="text-sm font-bold text-ink">
                  {i + 1}. {s.skillName}
                </p>
                {(s.currentProficiencyLevel || s.requiredProficiencyLevel || s.gapLevel) && (
                  <p className="text-[11px] text-muted">
                    {s.currentProficiencyLevel || s.requiredProficiencyLevel
                      ? `${s.currentProficiencyLevel ?? "Not shown yet"} → ${s.requiredProficiencyLevel ?? "?"}`
                      : ""}
                    {s.gapLevel ? `${s.currentProficiencyLevel || s.requiredProficiencyLevel ? " · " : ""}${s.gapLevel.toLowerCase()} gap` : ""}
                  </p>
                )}
                {!!s.lessons_studied && (
                  <p className="text-[11px] text-muted">
                    {s.lessons_studied} lesson{s.lessons_studied === 1 ? "" : "s"} in this plan
                    {s.last_studied_at ? ` · last ${new Date(s.last_studied_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : ""}
                  </p>
                )}
              </div>
              {s.next ? (
                <button
                  onClick={() => onTeach(s.skillName, s.next!)}
                  disabled={busy}
                  className="shrink-0 border border-ink bg-lime px-2 py-1 text-[11px] font-bold uppercase text-ink hover:-translate-y-0.5 disabled:opacity-50"
                >
                  {s.next === "beginner" && s.stages[0].percent == null ? "Start" : `Continue: ${levelLabel(s.next)}`}
                </button>
              ) : (
                <span className="flex shrink-0 items-center gap-1 text-[11px] font-bold text-ink">
                  <CheckCircle2 className="size-3.5" /> Done
                </span>
              )}
            </div>
            <div className="flex gap-1">
              {s.stages.map((st) => (
                <span
                  key={st.level}
                  title={st.percent == null ? `${st.label}: not started` : `${st.label}: best ${st.percent}%`}
                  className={`flex-1 border border-ink px-1 py-0.5 text-center text-[10px] font-bold ${
                    (st.percent ?? 0) >= PASS ? "bg-lime" : st.percent != null ? "bg-butter" : "bg-white text-muted"
                  }`}
                >
                  {st.label.slice(0, 3)}
                  {st.percent != null ? ` ${st.percent}%` : ""}
                </span>
              ))}
            </div>
          </li>
        ))}
      </ol>
      <p className="text-[10px] text-muted">
        From your readiness analysis. Each skill has three stages; pass a stage&apos;s quiz ({PASS}%+) to move on.
      </p>
    </section>
  );
}
