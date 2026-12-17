"use client";

import React, { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Loader2,
  SkipForward,
  X,
} from "lucide-react";
import {
  STUDENT_MODAL_CARD,
  STUDENT_MODAL_OVERLAY,
  STUDENT_PRIMARY_BUTTON,
  STUDENT_SECONDARY_BUTTON,
  StudentBadge,
} from "@/components/student/ui";
import type {
  ProficiencyLevel,
  ProfileSkill,
  SkillProficiencyOut,
  SkillProficiencyUpdateItem,
} from "@/lib/profileApi";
import type { IndustryProfileRequirementItem } from "@/lib/readinessApi";

export type ExperienceExposureChoice =
  | "TUTORIAL_GUIDED"
  | "INDEPENDENT_SMALL"
  | "INTEGRATED_APPS"
  | "COMPLEX_ENGINEERING"
  | "NOT_USED"
  | "NOT_SURE";

export type QuestionnaireChoice = ExperienceExposureChoice | ProficiencyLevel | "SKIP";

export interface ProficiencyQuestionnaireSkill {
  skillId: string;
  skillName: string;
  existingProficiencyLevel: string | null;
  existingProficiencySource: string | null;
}

export interface QuestionnaireResponseSnapshotItem {
  skill_id: string;
  skill_name: string;
  question_prompt: string;
  selected_option_id: string;
  selected_option_label: string;
  mapped_proficiency_level: ProficiencyLevel | null;
  proficiency_source: "SELF_REPORTED" | "NOT_ASSESSED";
}

export const PROFICIENCY_OPTIONS: Array<{
  value: ExperienceExposureChoice;
  label: string;
  description: string;
  mappedLevel: ProficiencyLevel | null;
}> = [
  {
    value: "TUTORIAL_GUIDED",
    label: "Tutorial-guided practice",
    description: "I have only followed tutorials or guided exercises.",
    mappedLevel: "BEGINNER",
  },
  {
    value: "INDEPENDENT_SMALL",
    label: "Independent small exercises",
    description: "I have completed small tasks or exercises independently.",
    mappedLevel: "BEGINNER",
  },
  {
    value: "INTEGRATED_APPS",
    label: "Building applications or features",
    description:
      "I have built an application or feature independently, or integrated it with APIs, state, or other components.",
    mappedLevel: "INTERMEDIATE",
  },
  {
    value: "COMPLEX_ENGINEERING",
    label: "Complex engineering decisions",
    description:
      "I have made complex architectural or engineering decisions involving this skill.",
    mappedLevel: "ADVANCED",
  },
  {
    value: "NOT_USED",
    label: "Have not used this skill",
    description: "I have not used this skill in practice (recorded as NOT_ASSESSED).",
    mappedLevel: null,
  },
  {
    value: "NOT_SURE",
    label: "Not sure / cannot assess",
    description: "I am not sure or cannot assess my practical exposure yet (recorded as NOT_ASSESSED).",
    mappedLevel: null,
  },
];

export function buildQuestionnaireQuestionPrompt(skillName: string): string {
  return `How would you describe your experience working with ${skillName}?`;
}

/**
 * Filters target requirements to core requirements for ROLE analyses while preserving
 * all supplied requirements for VACANCY analyses.
 */
export function filterRequirementsForQuestionnaire<
  T extends Pick<IndustryProfileRequirementItem, "id" | "skill_id" | "standard_name">,
>(
  requirements: T[],
  targetType: "ROLE" | "VACANCY",
  coreRequirementIds?: string[] | null,
): T[] {
  if (targetType === "VACANCY") {
    return requirements;
  }
  if (!coreRequirementIds || coreRequirementIds.length === 0) {
    return requirements;
  }
  const coreSet = new Set(coreRequirementIds);
  const filtered = requirements.filter((r) => r.id && coreSet.has(r.id));
  return filtered.length > 0 ? filtered : requirements;
}

/**
 * Identifies canonical target requirements that exist in the student's C02 profile
 * but lack an assessed proficiency level (missing or NOT_ASSESSED).
 * Evidence confidence is intentionally ignored so it is never treated as proficiency.
 */
export function extractSkillsNeedingProficiency(
  requirements: Pick<IndustryProfileRequirementItem, "skill_id" | "standard_name">[],
  studentSkills: Pick<ProfileSkill, "skill_id" | "name" | "proficiency_level" | "proficiency_source">[],
  authoritativeProficiencies?: Pick<
    SkillProficiencyOut,
    "skill_id" | "proficiency_level" | "proficiency_source"
  >[],
): ProficiencyQuestionnaireSkill[] {
  const studentById = new Map<
    string,
    Pick<ProfileSkill, "skill_id" | "name" | "proficiency_level" | "proficiency_source">
  >();
  for (const skill of studentSkills) {
    if (skill.skill_id) {
      studentById.set(skill.skill_id, skill);
    }
  }

  const authoritativeById = new Map<
    string,
    Pick<SkillProficiencyOut, "skill_id" | "proficiency_level" | "proficiency_source">
  >();
  for (const prof of authoritativeProficiencies || []) {
    if (prof.skill_id) {
      authoritativeById.set(prof.skill_id, prof);
    }
  }

  const seen = new Set<string>();
  const needingInput: ProficiencyQuestionnaireSkill[] = [];

  for (const req of requirements) {
    const skillId = req.skill_id;
    if (!skillId || seen.has(skillId)) {
      continue;
    }
    const studentSkill = studentById.get(skillId);
    // Only ask about skills that belong to the student's C02 profile.
    if (!studentSkill) {
      continue;
    }
    seen.add(skillId);

    const authRecord = authoritativeById.get(skillId);
    const level = authRecord?.proficiency_level ?? studentSkill.proficiency_level ?? null;
    const source = authRecord?.proficiency_source ?? studentSkill.proficiency_source ?? null;

    const hasAssessedLevel =
      typeof level === "string" &&
      level.trim().length > 0 &&
      source !== "NOT_ASSESSED";

    if (!hasAssessedLevel) {
      needingInput.push({
        skillId,
        skillName: studentSkill.name || req.standard_name,
        existingProficiencyLevel: level,
        existingProficiencySource: source,
      });
    }
  }

  return needingInput;
}

function resolveChoiceMapping(choice: QuestionnaireChoice | undefined): {
  level: ProficiencyLevel | null;
  source: "SELF_REPORTED" | "NOT_ASSESSED";
  optionId: string;
  optionLabel: string;
} {
  if (choice === "BEGINNER" || choice === "INTERMEDIATE" || choice === "ADVANCED") {
    return {
      level: choice,
      source: "SELF_REPORTED",
      optionId: choice,
      optionLabel: choice,
    };
  }
  const matched = PROFICIENCY_OPTIONS.find((opt) => opt.value === choice);
  if (matched) {
    return {
      level: matched.mappedLevel,
      source: matched.mappedLevel ? "SELF_REPORTED" : "NOT_ASSESSED",
      optionId: matched.value,
      optionLabel: matched.label,
    };
  }
  return {
    level: null,
    source: "NOT_ASSESSED",
    optionId: choice === "SKIP" ? "NOT_SURE" : "SKIPPED",
    optionLabel: choice === "SKIP" ? "Not sure / cannot assess" : "Skipped",
  };
}

/**
 * Maps questionnaire selections into the exact C02 PUT /proficiency payload contract.
 */
export function buildProficiencyUpdatePayload(
  skills: Pick<ProficiencyQuestionnaireSkill, "skillId">[],
  answers: Record<string, QuestionnaireChoice>,
): SkillProficiencyUpdateItem[] {
  return skills.map((skill) => {
    const mapped = resolveChoiceMapping(answers[skill.skillId]);
    if (mapped.level) {
      return {
        skill_id: skill.skillId,
        proficiency_level: mapped.level,
        proficiency_source: "SELF_REPORTED",
      };
    }
    return {
      skill_id: skill.skillId,
      proficiency_level: null,
      proficiency_source: "NOT_ASSESSED",
    };
  });
}

export function buildQuestionnaireSnapshot(
  skills: Pick<ProficiencyQuestionnaireSkill, "skillId" | "skillName">[],
  answers: Record<string, QuestionnaireChoice>,
): QuestionnaireResponseSnapshotItem[] {
  return skills.map((skill) => {
    const mapped = resolveChoiceMapping(answers[skill.skillId]);
    return {
      skill_id: skill.skillId,
      skill_name: skill.skillName,
      question_prompt: buildQuestionnaireQuestionPrompt(skill.skillName),
      selected_option_id: mapped.optionId,
      selected_option_label: mapped.optionLabel,
      mapped_proficiency_level: mapped.level,
      proficiency_source: mapped.source,
    };
  });
}

interface ProficiencyQuestionnaireModalProps {
  isOpen: boolean;
  targetLabel: string;
  targetType: "ROLE" | "VACANCY";
  skills: ProficiencyQuestionnaireSkill[];
  submitting: boolean;
  errorMessage: string | null;
  onClose: () => void;
  onSubmit: (
    items: SkillProficiencyUpdateItem[],
    snapshot?: QuestionnaireResponseSnapshotItem[],
  ) => Promise<void> | void;
  onSkipAll: (
    items: SkillProficiencyUpdateItem[],
    snapshot?: QuestionnaireResponseSnapshotItem[],
  ) => Promise<void> | void;
}

export function ProficiencyQuestionnaireModal({
  isOpen,
  targetLabel,
  targetType,
  skills,
  submitting,
  errorMessage,
  onClose,
  onSubmit,
  onSkipAll,
}: ProficiencyQuestionnaireModalProps) {
  const [activeKey, setActiveKey] = useState("");
  const [currentIndex, setCurrentIndex] = useState(0);
  const [answers, setAnswers] = useState<Record<string, QuestionnaireChoice>>({});

  const nextKey = isOpen ? `${targetLabel}:${skills.length}` : "";
  if (nextKey !== activeKey) {
    setActiveKey(nextKey);
    if (isOpen) {
      setCurrentIndex(0);
      setAnswers({});
    }
  }

  if (!isOpen || skills.length === 0) {
    return null;
  }

  const safeIndex = Math.min(currentIndex, skills.length - 1);
  const activeSkill = skills[safeIndex];
  const selectedChoice = answers[activeSkill.skillId];

  const answeredCount = skills.filter((s) => {
    const mapped = resolveChoiceMapping(answers[s.skillId]);
    return mapped.level !== null;
  }).length;
  const skippedCount = skills.filter((s) => {
    const val = answers[s.skillId];
    return val === "NOT_USED" || val === "NOT_SURE" || val === "SKIP";
  }).length;
  const completedCount = answeredCount + skippedCount;
  const progressPct = Math.round((completedCount / skills.length) * 100);

  const handleSelect = (choice: QuestionnaireChoice) => {
    setAnswers((prev) => ({
      ...prev,
      [activeSkill.skillId]: choice,
    }));
  };

  const handleSubmit = () => {
    void onSubmit(
      buildProficiencyUpdatePayload(skills, answers),
      buildQuestionnaireSnapshot(skills, answers),
    );
  };

  const handleSkipAll = () => {
    const allSkipped: Record<string, QuestionnaireChoice> = {};
    for (const s of skills) {
      allSkipped[s.skillId] = "NOT_SURE";
    }
    void onSkipAll(
      buildProficiencyUpdatePayload(skills, allSkipped),
      buildQuestionnaireSnapshot(skills, allSkipped),
    );
  };

  return (
    <div
      className={STUDENT_MODAL_OVERLAY}
      role="dialog"
      aria-modal="true"
      aria-labelledby="proficiency-questionnaire-title"
    >
      <div className={`${STUDENT_MODAL_CARD} flex max-h-[90vh] max-w-xl flex-col`}>
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#e4dfd5] bg-[#faf8f4] px-6 py-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <ClipboardCheck className="size-5 shrink-0 text-[#5b3df5]" aria-hidden="true" />
              <h2
                id="proficiency-questionnaire-title"
                className="font-display text-lg font-semibold text-[#141413]"
              >
                Self-Reported Proficiency Check
              </h2>
              <StudentBadge tone={targetType === "VACANCY" ? "blue" : "purple"}>
                {targetType === "VACANCY" ? "Vacancy" : "Career Role"}
              </StudentBadge>
            </div>
            <p className="mt-1 truncate text-xs font-medium text-[#5f5f5f]">
              Target: {targetLabel}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close questionnaire"
            className="cursor-pointer rounded-xl border border-[#d9d3c6] bg-white p-2 text-[#5f5f5f] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] disabled:opacity-50"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>

        {/* Body */}
        <div className="space-y-4 overflow-y-auto p-6">
          {/* Self-reported disclaimer */}
          <div className="rounded-2xl border border-[#f2d48f] bg-[#ffefc7]/45 px-4 py-3 text-xs font-medium text-[#6e4500]">
            These answers are saved to your profile as{" "}
            <span className="font-semibold">self-reported</span> proficiency, not
            independently verified assessments. You may skip any skill.
          </div>

          {/* Progress bar & counters */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs font-semibold text-[#141413]">
              <span>
                Skill {safeIndex + 1} of {skills.length} ({skills.length} requiring input)
              </span>
              <span className="text-[#5f5f5f]">
                {answeredCount} rated · {skippedCount} skipped
              </span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-[#ebe9e3]">
              <div
                className="h-full rounded-full bg-[#5b3df5] transition-all duration-200"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>

          {/* Error banner */}
          {errorMessage && (
            <div className="flex items-start gap-2.5 rounded-2xl border border-[#eabebe] bg-[#fdf2f2] p-3 text-xs font-medium text-[#842a2a]">
              <AlertCircle className="mt-0.5 size-4 shrink-0 text-[#c62828]" aria-hidden="true" />
              <span>{errorMessage}</span>
            </div>
          )}

          {/* Active skill question */}
          <div className="space-y-3 rounded-2xl border border-[#e4dfd5] bg-[#faf8f4] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="font-display text-base font-semibold text-[#141413]">
                  {activeSkill.skillName}
                </h3>
                <p className="mt-0.5 text-xs font-medium text-[#5f5f5f]">
                  {buildQuestionnaireQuestionPrompt(activeSkill.skillName)}
                </p>
              </div>
              <span className="rounded-full border border-[#d9d3c6] bg-white px-2.5 py-0.5 text-[11px] font-medium text-[#5f5f5f]">
                Current:{" "}
                {activeSkill.existingProficiencySource === "NOT_ASSESSED"
                  ? "Not Assessed"
                  : activeSkill.existingProficiencyLevel || "Not Provided"}
              </span>
            </div>

            <div className="grid grid-cols-1 gap-2">
              {PROFICIENCY_OPTIONS.map((option) => {
                const isSelected = selectedChoice === option.value;
                const isNeutral = option.value === "NOT_USED" || option.value === "NOT_SURE";
                return (
                  <button
                    key={option.value}
                    type="button"
                    disabled={submitting}
                    onClick={() => handleSelect(option.value)}
                    className={`flex w-full cursor-pointer items-start justify-between gap-3 rounded-xl border p-3 text-left transition-colors ${
                      isSelected
                        ? isNeutral
                          ? "border-[#a39b8b] bg-[#ebe9e3]/60"
                          : "border-[#5b3df5] bg-[#efe8ff]/70"
                        : "border-[#e4dfd5] bg-white hover:border-[#c8bfee] hover:bg-[#faf8ff]"
                    }`}
                  >
                    <div>
                      <p className="text-sm font-semibold text-[#141413]">{option.label}</p>
                      <p className="mt-0.5 text-xs text-[#5f5f5f]">{option.description}</p>
                    </div>
                    {isSelected && (
                      <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-[#5b3df5]" aria-hidden="true" />
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#e4dfd5] bg-[#faf8f4] px-6 py-4">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={submitting || safeIndex === 0}
              onClick={() => setCurrentIndex((idx) => Math.max(0, idx - 1))}
              className={`${STUDENT_SECONDARY_BUTTON} px-3 py-2 text-xs`}
            >
              <ChevronLeft className="size-4" aria-hidden="true" />
              Back
            </button>
            {safeIndex < skills.length - 1 && (
              <button
                type="button"
                disabled={submitting}
                onClick={() => setCurrentIndex((idx) => Math.min(skills.length - 1, idx + 1))}
                className={`${STUDENT_SECONDARY_BUTTON} px-3 py-2 text-xs`}
              >
                Next
                <ChevronRight className="size-4" aria-hidden="true" />
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={handleSkipAll}
              className={`${STUDENT_SECONDARY_BUTTON} px-3 py-2 text-xs`}
            >
              <SkipForward className="size-3.5" aria-hidden="true" />
              Skip All
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={handleSubmit}
              className={`${STUDENT_PRIMARY_BUTTON} px-4 py-2 text-xs sm:text-sm`}
            >
              {submitting ? (
                <>
                  <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  Saving...
                </>
              ) : (
                <span>Save &amp; Run Analysis</span>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
